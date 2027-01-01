(function () {
  "use strict";

  var THEME_KEY = "story-reader.theme";
  var READ_KEY = "story-reader.read";
  var WORDS_PER_MINUTE = 230;

  var page = document.body.getAttribute("data-page");
  var catalogUrl = document.body.getAttribute("data-catalog") || "data/series.json";
  var catalog = null;
  var avatars = {};
  var active = null;
  var readState = loadRead();
  var filter = "all";
  // No saved sort preference. Newest is the default; Oldest first applies only
  // after an explicit choice in the series-page control, for this page view.
  var sort = "newest";
  var query = "";
  var homeQuery = "";
  var selectedAuthorSlug = "";
  var showAllStories = false;
  var highlightToken = 0;
  var bound = false;
  var homeBound = false;
  var homeScrollPending = false;

  var $ = function (id) {
    return document.getElementById(id);
  };

  function storageGet(key) {
    try {
      return localStorage.getItem(key);
    } catch (error) {
      return null;
    }
  }

  function storageSet(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch (error) {}
  }

  function loadRead() {
    try {
      var parsed = JSON.parse(storageGet(READ_KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (error) {
      return {};
    }
  }

  function saveRead() {
    storageSet(READ_KEY, JSON.stringify(readState));
  }

  function isRead(seriesId, chapterId) {
    return Boolean(readState[seriesId] && readState[seriesId][chapterId]);
  }

  function isHttp(url) {
    return typeof url === "string" && /^https?:\/\//i.test(url);
  }

  // Hosted archives may store site-root-relative image paths such as
  // read/<chapter id>/images/<file>.webp so covers keep working if X media URLs break.
  function isLocalImage(url) {
    return typeof url === "string" && /^read\/[A-Za-z0-9._-]+\/images\/[A-Za-z0-9._-]+$/.test(url);
  }

  function isImageSrc(url) {
    return isHttp(url) || isLocalImage(url);
  }

  function resolveImageSrc(url) {
    if (!isLocalImage(url)) return url;
    if (page === "series") return "../../" + url;
    return url;
  }

  function el(tag, options) {
    var node = document.createElement(tag);
    var opts = options || {};
    if (opts.className) node.className = opts.className;
    if (opts.text != null) node.textContent = opts.text;
    if (opts.attrs) {
      Object.keys(opts.attrs).forEach(function (key) {
        if (opts.attrs[key] != null) node.setAttribute(key, String(opts.attrs[key]));
      });
    }
    (opts.children || []).forEach(function (child) {
      if (child == null || child === false) return;
      node.append(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function normalize(text) {
    return String(text || "").toLowerCase().replace(/\s+/g, " ").trim();
  }

  function formatDate(value) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return "";
    var parts = value.split("-").map(Number);
    var date = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    if (Number.isNaN(date.getTime())) return "";
    return new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      timeZone: "UTC"
    }).format(date);
  }

  function positiveCount(value) {
    return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
  }

  function totalWords(series) {
    var total = 0;
    var any = false;
    (series.ordered || []).forEach(function (chapter) {
      var words = positiveCount(chapter.word_count);
      if (words == null) return;
      total += words;
      any = true;
    });
    return any ? total : null;
  }

  // Image comics store every page in image_urls. A missing or unusable list
  // falls back to cover_url. Prose chapters omit image_urls and keep the thumbnail.
  function chapterImageUrls(chapter) {
    var urls = [];
    if (Array.isArray(chapter.image_urls)) {
      chapter.image_urls.forEach(function (url) {
        if (isImageSrc(url)) urls.push(resolveImageSrc(url));
      });
    }
    if (!urls.length && Array.isArray(chapter.image_urls) && isImageSrc(chapter.cover_url)) {
      urls.push(resolveImageSrc(chapter.cover_url));
    }
    return urls;
  }

  function pageCountText(count) {
    return count === 1 ? "1 page" : count.toLocaleString("en-US") + " pages";
  }

  function totalPages(series) {
    var total = 0;
    var any = false;
    (series.ordered || []).forEach(function (chapter) {
      var pages = chapterImageUrls(chapter);
      if (!pages.length) return;
      total += pages.length;
      any = true;
    });
    return any ? total : null;
  }

  // Large Wattpad totals (hundreds of thousands of words) stay short on the index.
  // The exact grouped count is exposed as the element's title.
  function formatWordTotal(count) {
    if (count >= 1000000) return compactUnit(count / 1000000) + "M words";
    if (count >= 10000) return compactUnit(count / 1000) + "k words";
    return count.toLocaleString("en-US") + (count === 1 ? " word" : " words");
  }

  function compactUnit(value) {
    var rounded = Math.round(value * 10) / 10;
    return String(rounded);
  }

  function exactWordLabel(count) {
    return count.toLocaleString("en-US") + (count === 1 ? " word" : " words");
  }

  function readingMinutes(words) {
    return Math.max(1, Math.round(words / WORDS_PER_MINUTE));
  }

  // x-articles, x-posts (long posts), and x-posts-and-articles all link out as X.
  // plasticskillet is a download-page source and must not be labeled as X.
  // ao3 is Archive of Our Own and must not be labeled as X or Wattpad.
  // googledocs is a published Google Doc and must not be labeled as Wattpad.
  function isWattpad(series) {
    return Boolean(series) && (series.source_type === "wattpad" || series.platform === "wattpad");
  }

  function isPlasticSkillet(series) {
    return Boolean(series) && (series.source_type === "plasticskillet" || series.platform === "plasticskillet");
  }

  function isAo3(series) {
    return Boolean(series) && (series.source_type === "ao3" || series.platform === "ao3");
  }

  function isGoogleDocs(series) {
    return Boolean(series) && (series.source_type === "googledocs" || series.platform === "googledocs");
  }

  function platformKey(series) {
    if (isWattpad(series)) return "wattpad";
    if (isPlasticSkillet(series)) return "plasticskillet";
    if (isAo3(series)) return "ao3";
    if (isGoogleDocs(series)) return "googledocs";
    return "x";
  }

  function platformName(series) {
    var key = platformKey(series);
    if (key === "wattpad") return "Wattpad";
    if (key === "plasticskillet") return "Plastic Skillet";
    if (key === "ao3") return "AO3";
    if (key === "googledocs") return "Google Docs";
    return "X";
  }

  function platformBadge(key) {
    var name = key === "wattpad" ? "Wattpad" : key === "plasticskillet" ? "Plastic Skillet" : key === "ao3" ? "AO3" : key === "googledocs" ? "Google Docs" : "X";
    return el("span", { className: "platform-badge platform-" + key, text: name });
  }

  // Author pages can live on a different site from the chapters, as with
  // Plastic Skillet books whose author_url is the writer's X profile.
  function authorPlatformName(series) {
    var url = String((series && series.author_url) || "");
    if (/wattpad\.com/i.test(url)) return "Wattpad";
    if (/archiveofourown\.org/i.test(url)) return "AO3";
    if (/(?:^|\/\/|\.)(?:x|twitter)\.com\//i.test(url)) return "X";
    return platformName(series);
  }

  // Optional companion to an X series. Other Wattpad stories already link out
  // through their chapter URLs, so this stays off unless wattpad_url is set.
  function wattpadUrls(items) {
    var seen = Object.create(null);
    var urls = [];
    items.forEach(function (series) {
      var url = series && series.wattpad_url;
      if (!isHttp(url) || seen[url]) return;
      seen[url] = true;
      urls.push(url);
    });
    return urls;
  }

  function wattpadLink(url, className) {
    return el("a", {
      className: className,
      text: "Wattpad",
      attrs: {
        href: url,
        target: "_blank",
        rel: "noopener noreferrer",
        "aria-label": "Wattpad story"
      }
    });
  }

  function sharedPlatform(items) {
    if (!items.length) return "";
    var key = platformKey(items[0]);
    for (var i = 1; i < items.length; i += 1) {
      if (platformKey(items[i]) !== key) return "";
    }
    return key;
  }

  function seriesBadgeNodes(series) {
    var nodes = [];
    if (typeof series.completed === "boolean") {
      nodes.push(el("span", {
        className: "badge " + (series.completed ? "badge-completed" : "badge-ongoing"),
        text: series.completed ? "Completed" : "Ongoing"
      }));
    }
    if (series.mature === true) {
      nodes.push(el("span", { className: "badge badge-mature", text: "Mature" }));
    }
    return nodes;
  }

  function prefersReducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function seriesIdFromLocation() {
    var parts = location.pathname.split("/").filter(function (part) {
      return part && part !== "index.html";
    });
    var index = parts.lastIndexOf("series");
    if (index === -1 || !parts[index + 1]) return "";
    try {
      return decodeURIComponent(parts[index + 1]);
    } catch (error) {
      return parts[index + 1];
    }
  }

  function seriesHref(id) {
    return "series/" + encodeURIComponent(id) + "/";
  }

  // Chapter numbers follow reading order and stay put when the list is re-sorted.
  // A Different Kind of Bravery is already in part order. Part 2 is dated a day
  // before Part 1, so that series must keep the catalog sequence.
  // Wattpad parts are the story order. Their dates are not, so never sort them by date.
  // AO3 chapters are already in reading order, and several can share a date.
  // Google Docs books are listed in reading order.
  function preservesCatalogOrder(series) {
    if (!series) return false;
    if (series.id === "mattredegar-a-different-kind-of-bravery") return true;
    return isWattpad(series) || isAo3(series) || isGoogleDocs(series);
  }

  function withNumbers(chapters, preserveOrder) {
    var entries = chapters.map(function (chapter, index) {
      return { chapter: chapter, index: index };
    });
    if (!preserveOrder) {
      entries.sort(function (a, b) {
        var byDate = String(a.chapter.published_date || "").localeCompare(String(b.chapter.published_date || ""));
        if (byDate) return byDate;
        var byCreated = String(a.chapter.created_at || "").localeCompare(String(b.chapter.created_at || ""));
        if (byCreated) return byCreated;
        return a.index - b.index;
      });
    }
    return entries.map(function (entry, index) {
      var chapter = Object.assign({}, entry.chapter);
      chapter.id = chapter.id == null || chapter.id === "" ? "chapter-" + (index + 1) : String(chapter.id);
      chapter.number = index + 1;
      return chapter;
    });
  }

  function progressOf(series) {
    var chapters = series.ordered || [];
    var read = 0;
    chapters.forEach(function (chapter) {
      if (isRead(series.id, chapter.id)) read += 1;
    });
    return { read: read, total: chapters.length };
  }

  function seriesAllRead(series) {
    var progress = progressOf(series);
    return progress.total > 0 && progress.read === progress.total;
  }

  function seriesToggleAction(series) {
    return seriesAllRead(series) ? "Mark all unread" : "Mark all read";
  }

  function setSeriesRead(series, read) {
    if (!series) return;
    var chapters = series.ordered || [];
    if (read) {
      if (!chapters.length) return;
      var bucket = {};
      chapters.forEach(function (chapter) {
        bucket[chapter.id] = true;
      });
      readState[series.id] = bucket;
    } else {
      delete readState[series.id];
    }
    saveRead();
  }

  function toggleSeriesRead(series) {
    if (!series || !(series.ordered || []).length) return;
    setSeriesRead(series, !seriesAllRead(series));
  }

  function syncSeriesToggle(button, series, options) {
    if (!button || !series) return;
    var opts = options || {};
    var allRead = seriesAllRead(series);
    var action = seriesToggleAction(series);
    var title = series.title || "this story";
    button.disabled = !(series.ordered && series.ordered.length);
    button.setAttribute("aria-pressed", allRead ? "true" : "false");
    button.setAttribute("aria-label", "Toggle read/unread all for " + title + ". " + action);
    button.title = action;
    if (opts.compact) button.textContent = allRead ? "Mark unread" : "Mark read";
  }

  function seriesToggleButton(series) {
    var button = el("button", {
      className: "row-read-toggle",
      attrs: {
        type: "button",
        "data-series-toggle": series.id
      }
    });
    syncSeriesToggle(button, series, { compact: true });
    return button;
  }

  function progressText(progress) {
    return progress.read + " of " + progress.total + " read";
  }

  function chapterCountText(total) {
    return total === 1 ? "1 chapter" : total + " chapters";
  }

  function haystack(chapter) {
    return normalize((chapter.title || "") + " " + (chapter.caption || ""));
  }

  function matchesQuery(chapter) {
    var needle = normalize(query);
    if (!needle) return true;
    return haystack(chapter).indexOf(needle) !== -1;
  }

  function matchesFilter(chapter) {
    var read = isRead(active.id, chapter.id);
    if (filter === "read") return read;
    if (filter === "unread") return !read;
    return true;
  }

  function visibleChapters() {
    var list = active.ordered.filter(function (chapter) {
      return matchesQuery(chapter) && matchesFilter(chapter);
    });
    if (sort === "newest") list.reverse();
    return list;
  }

  function tally() {
    var all = 0;
    var read = 0;
    active.ordered.forEach(function (chapter) {
      if (!matchesQuery(chapter)) return;
      all += 1;
      if (isRead(active.id, chapter.id)) read += 1;
    });
    return { all: all, unread: all - read, read: read };
  }

  function applyTheme(theme, persist) {
    var dark = theme === "dark";
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
    var toggle = $("theme-toggle");
    if (toggle) {
      toggle.setAttribute("aria-pressed", dark ? "true" : "false");
      toggle.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
    }
    var label = $("theme-label");
    if (label) label.textContent = dark ? "Light theme" : "Dark theme";
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#141210" : "#f4efe6");
    if (persist) storageSet(THEME_KEY, dark ? "dark" : "light");
  }

  function initTheme() {
    applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light", false);
    var toggle = $("theme-toggle");
    if (!toggle) return;
    toggle.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next, true);
    });
    var media = window.matchMedia("(prefers-color-scheme: dark)");
    var onChange = function (event) {
      if (storageGet(THEME_KEY)) return;
      applyTheme(event.matches ? "dark" : "light", false);
    };
    if (media.addEventListener) media.addEventListener("change", onChange);
  }

  function setStatus(message, isError) {
    var status = $("status");
    if (!status) return;
    status.hidden = !message;
    status.textContent = message || "";
    status.classList.toggle("is-error", Boolean(isError));
  }

  // published_date, then created_at. Empty values sort before any real timestamp.
  function compareByDate(a, b) {
    var left = a || {};
    var right = b || {};
    var byDate = String(left.published_date || "").localeCompare(String(right.published_date || ""));
    if (byDate) return byDate;
    return String(left.created_at || "").localeCompare(String(right.created_at || ""));
  }

  function newestChapter(series) {
    var chapters = series.ordered || series.chapters || [];
    var best = null;
    chapters.forEach(function (chapter) {
      if (!best || compareByDate(best, chapter) < 0) best = chapter;
    });
    return best;
  }

  function isHiddenSeries(series) {
    return Boolean(series && series.hidden === true);
  }

  // Index rendering uses only listed series. Hidden series stay in
  // the catalog so their series pages and hosted books still open from a direct URL.
  function listedSeries() {
    return (catalog.series || []).filter(function (series) {
      return !isHiddenSeries(series);
    });
  }

  // Render-only. catalog.series and data/series.json stay in file order.
  function seriesByNewest(seriesList) {
    return seriesList.map(function (series, index) {
      return { series: series, index: index };
    }).sort(function (a, b) {
      var byDate = compareByDate(newestChapter(a.series), newestChapter(b.series));
      if (byDate) return -byDate;
      return a.index - b.index;
    }).map(function (entry) {
      return entry.series;
    });
  }

  // Group by the exact catalog author string so one writer with two handles
  // (Legyarn / @Legyarn6480) still appears as a single author.
  function groupSeries(series) {
    var groups = [];
    var map = new Map();
    series.forEach(function (item) {
      var author = item.author || "Independent";
      var handle = item.author_handle || "";
      if (!map.has(author)) {
        var group = {
          author: author,
          handle: handle,
          handles: [],
          items: [],
          slug: authorSlug(author)
        };
        map.set(author, group);
        groups.push(group);
      }
      var group = map.get(author);
      group.items.push(item);
      if (handle && group.handles.indexOf(handle) === -1) group.handles.push(handle);
      if (!group.handle && handle) group.handle = handle;
    });
    return groups;
  }

  function handleKey(handle) {
    return String(handle || "").replace(/^@+/, "").trim().toLowerCase();
  }

  // Index only. Pin @BoringBattlecry, then sort other authors by display name.
  // Items inside a group keep the newest-chapter order from seriesByNewest.
  // Nate's trilogy stays in catalog order: Wedding Day, Honeymoon, First Year.
  function groupHandles(group) {
    if (group && Array.isArray(group.handles) && group.handles.length) return group.handles;
    return group && group.handle ? [group.handle] : [];
  }

  function groupHasHandle(group, handle) {
    var needle = handleKey(handle);
    return groupHandles(group).some(function (item) {
      return handleKey(item) === needle;
    });
  }

  function orderAuthorGroups(groups) {
    return groups.map(function (group, index) {
      return { group: group, index: index };
    }).sort(function (a, b) {
      var aOwner = groupHasHandle(a.group, "boringbattlecry") || String(a.group.author || "") === "BoringBattlecry" ? 0 : 1;
      var bOwner = groupHasHandle(b.group, "boringbattlecry") || String(b.group.author || "") === "BoringBattlecry" ? 0 : 1;
      if (aOwner !== bOwner) return aOwner - bOwner;
      var byName = String(a.group.author || "").toLowerCase().localeCompare(String(b.group.author || "").toLowerCase());
      if (byName) return byName;
      return a.index - b.index;
    }).map(function (entry) {
      return entry.group;
    });
  }

  function itemsForGroup(group) {
    if (!groupHasHandle(group, "cristotheranger")) return group.items;
    var rank = new Map();
    (catalog.series || []).forEach(function (series, index) {
      rank.set(series.id, index);
    });
    return group.items.slice().sort(function (a, b) {
      return (rank.get(a.id) || 0) - (rank.get(b.id) || 0);
    });
  }

  function coverUrl(series) {
    if (isImageSrc(series.story_cover_url)) return resolveImageSrc(series.story_cover_url);
    var found = "";
    (series.ordered || []).some(function (chapter) {
      if (isImageSrc(chapter.cover_url)) {
        found = resolveImageSrc(chapter.cover_url);
        return true;
      }
      return false;
    });
    return found;
  }

  function thumbFallback(series) {
    var title = (series.title || "").trim();
    return el("span", { className: "thumb-fallback", text: title ? title.charAt(0).toUpperCase() : "?" });
  }

  function thumbFrame(series) {
    var frame = el("span", { className: "thumb-frame", attrs: { "aria-hidden": "true" } });
    var cover = coverUrl(series);
    if (!cover) {
      frame.append(thumbFallback(series));
      return frame;
    }
    var image = el("img", {
      className: "thumb",
      attrs: {
        src: cover,
        alt: "",
        loading: "lazy",
        decoding: "async",
        referrerpolicy: "no-referrer"
      }
    });
    image.addEventListener("error", function () {
      frame.replaceChildren(thumbFallback(series));
    });
    frame.append(image);
    return frame;
  }

  function addRowMeta(meta, node) {
    if (meta.childNodes.length) {
      meta.append(el("span", { className: "sep", text: "·", attrs: { "aria-hidden": "true" } }));
    }
    meta.append(node);
  }

  function seriesRow(series, rowPlatform) {
    var progress = progressOf(series);
    var percent = progress.total ? Math.round((progress.read / progress.total) * 100) : 0;
    var title = series.title || "Untitled story";
    var words = totalWords(series);
    var pages = words == null ? totalPages(series) : null;
    var href = seriesHref(series.id);
    var label = title + ", " + chapterCountText(progress.total);
    if (words != null) label += ", " + exactWordLabel(words);
    else if (pages != null) label += ", " + pageCountText(pages);
    seriesBadgeNodes(series).forEach(function (badge) {
      label += ", " + badge.textContent;
    });
    label += ", " + progressText(progress);

    var meta = el("span", { className: "series-row-meta" });
    if (rowPlatform) addRowMeta(meta, platformBadge(rowPlatform));
    addRowMeta(meta, el("span", { text: chapterCountText(progress.total) }));
    if (words != null) {
      addRowMeta(meta, el("span", {
        text: formatWordTotal(words),
        attrs: { title: exactWordLabel(words) }
      }));
    } else if (pages != null) {
      addRowMeta(meta, el("span", {
        text: pageCountText(pages),
        attrs: { title: pageCountText(pages) }
      }));
    }
    seriesBadgeNodes(series).forEach(function (badge) {
      addRowMeta(meta, badge);
    });
    addRowMeta(meta, el("span", { className: "row-progress", text: progressText(progress) }));

    return el("article", {
      className: "series-row",
      children: [
        el("a", {
          className: "series-open",
          attrs: { href: href, "aria-label": label },
          children: [
            thumbFrame(series),
            el("span", {
              className: "series-row-copy",
              children: [
                el("span", { className: "series-row-title", text: title, attrs: { title: title } }),
                meta,
                el("span", {
                  className: "mini-track",
                  attrs: { "aria-hidden": "true" },
                  children: [el("span", { className: "mini-bar", attrs: { style: "width: " + percent + "%" } })]
                })
              ]
            })
          ]
        }),
        el("span", {
          className: "row-actions",
          children: [
            el("a", {
              className: "row-continue",
              text: "Continue",
              attrs: { href: href + "#continue", "aria-label": "Continue " + title }
            }),
            seriesToggleButton(series)
          ]
        })
      ]
    });
  }

  function authorSlug(name) {
    var slug = String(name || "")
      .normalize("NFKD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "");
    return slug || "author";
  }

  function isAvatarSrc(url) {
    return typeof url === "string" && /^assets\/avatars\/[a-z0-9-]+\.webp$/.test(url);
  }

  function lookupAvatar(key) {
    if (!key || !Object.prototype.hasOwnProperty.call(avatars, key)) return undefined;
    return avatars[key];
  }

  function avatarSrcFor(group) {
    var keys = [group.author].concat(groupHandles(group));
    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      var found = lookupAvatar(key);
      if (found === undefined) found = lookupAvatar(String(key || "").replace(/^@+/, ""));
      if (found === undefined) continue;
      return isAvatarSrc(found) ? found : "";
    }
    return "";
  }

  function authorInitials(name) {
    var raw = String(name || "").trim();
    var spaced = raw.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_-]+/g, " ");
    var parts = spaced.split(/\s+/).filter(Boolean);
    if (!parts.length) return "?";
    if (parts.length === 1) {
      var word = parts[0].replace(/[^A-Za-z0-9]/g, "");
      return (word.slice(0, 2) || parts[0].slice(0, 2) || "?").toUpperCase();
    }
    return (parts[0].charAt(0) + parts[parts.length - 1].charAt(0)).toUpperCase();
  }

  function avatarNode(group) {
    var wrap = el("span", { className: "author-avatar", attrs: { "aria-hidden": "true" } });
    var fallback = el("span", { className: "author-monogram", text: authorInitials(group.author) });
    var src = avatarSrcFor(group);
    if (!src) {
      wrap.append(fallback);
      return wrap;
    }
    var image = el("img", {
      attrs: {
        src: src,
        alt: "",
        width: "92",
        height: "92",
        loading: "lazy",
        decoding: "async"
      }
    });
    image.addEventListener("error", function () {
      wrap.replaceChildren(fallback);
    });
    wrap.append(image);
    return wrap;
  }

  function groupChapterCount(group) {
    var total = 0;
    (group.items || []).forEach(function (series) {
      total += (series.ordered || []).length;
    });
    return total;
  }

  function groupMetaText(group) {
    var seriesCount = (group.items || []).length;
    var seriesText = seriesCount === 1 ? "1 series" : seriesCount + " series";
    if (seriesCount === 1) return seriesText;
    return seriesText + " · " + groupChapterCount(group) + " ch";
  }

  function homeGroups() {
    return orderAuthorGroups(groupSeries(seriesByNewest(listedSeries())));
  }

  function homeNeedle() {
    return normalize(homeQuery);
  }

  function seriesMatchesHomeQuery(series, needle) {
    if (!needle) return true;
    var haystack = normalize([
      series.title,
      series.author,
      series.author_handle
    ].join(" "));
    return haystack.indexOf(needle) !== -1;
  }

  function groupMatchesHomeQuery(group, needle) {
    if (!needle) return true;
    if (normalize(group.author).indexOf(needle) !== -1) return true;
    if (groupHandles(group).some(function (handle) {
      return normalize(handle).indexOf(needle) !== -1;
    })) return true;
    return (group.items || []).some(function (series) {
      return seriesMatchesHomeQuery(series, needle);
    });
  }

  function findGroupBySlug(groups, slug) {
    var needle = String(slug || "");
    for (var i = 0; i < groups.length; i += 1) {
      if (groups[i].slug === needle) return groups[i];
    }
    return null;
  }

  function parseHomeHash() {
    var raw = String(location.hash || "").replace(/^#/, "");
    if (!raw || raw === "authors" || raw === "stories") {
      return { slug: "", all: false, stories: raw === "stories" };
    }
    if (raw === "all") return { slug: "", all: true, stories: true };
    if (raw.indexOf("author=") === 0) {
      var value = raw.slice(7);
      try {
        value = decodeURIComponent(value);
      } catch (error) {}
      return { slug: value, all: false, stories: true };
    }
    return { slug: "", all: false, stories: false };
  }

  function applyHomeHash() {
    var parsed = parseHomeHash();
    selectedAuthorSlug = parsed.slug;
    showAllStories = parsed.all;
    return parsed;
  }

  function setHomeHash(next) {
    var target = next || "";
    var current = String(location.hash || "").replace(/^#/, "");
    if (current === target) {
      applyHomeHash();
      renderHome();
      return;
    }
    location.hash = target;
  }

  var membersCatalog = null;
  var membersSeriesId = "";
  var membersBound = false;

  function membersApi() {
    return window.StoryReaderLocked || null;
  }

  function membersCoverSrc(series) {
    var cover = series && series.cover_data_uri;
    return typeof cover === "string" && cover.indexOf("data:image/") === 0 ? cover : "";
  }

  function membersPlaceholder() {
    return el("span", {
      className: "author-monogram",
      text: "•",
      attrs: { "aria-hidden": "true" }
    });
  }

  function membersTileVisual(series) {
    var frame = el("span", { className: "author-avatar" });
    var cover = membersCoverSrc(series);
    if (cover) {
      var image = el("img", {
        attrs: {
          src: cover,
          alt: "",
          loading: "lazy",
          decoding: "async"
        }
      });
      image.addEventListener("error", function () {
        frame.replaceChildren(membersPlaceholder());
      });
      frame.append(image);
    } else {
      frame.append(membersPlaceholder());
    }
    return frame;
  }

  function membersTile(series) {
    var title = series.title || "Untitled story";
    var author = series.author || "";
    return el("button", {
      className: "author-tile",
      attrs: {
        type: "button",
        title: title,
        "aria-label": author ? title + ", " + author : title,
        "data-members-series": series.id || ""
      },
      children: [
        membersTileVisual(series),
        el("span", { className: "author-tile-name", text: title }),
        el("span", { className: "author-tile-meta", text: author })
      ]
    });
  }

  function membersChapterHref(chapter) {
    var path = chapter && typeof chapter.path === "string" ? chapter.path.trim() : "";
    if (!path || /^https?:\/\//i.test(path) || path.indexOf("..") !== -1) return "";
    return path;
  }

  function membersChapterRow(series, chapter) {
    var title = chapter.title || "Untitled chapter";
    var href = membersChapterHref(chapter);
    var read = Boolean(series.id && chapter.id && isRead(series.id, chapter.id));
    var words = positiveCount(chapter.word_count);
    var caption = typeof chapter.caption === "string" ? chapter.caption.trim() : "";
    var heading = el("p", { className: "members-chapter-title", text: title });
    if (read) heading.append(el("span", { className: "read-flag", text: "Read" }));
    var children = [heading];
    if (words) {
      children.push(el("p", {
        className: "members-chapter-meta",
        text: words.toLocaleString("en-US") + " words"
      }));
    }
    if (caption) children.push(el("p", { className: "members-chapter-caption", text: caption }));
    if (!href) {
      return el("div", { className: "members-chapter", children: children });
    }
    return el("a", {
      className: "members-chapter",
      attrs: { href: href },
      children: children
    });
  }

  function showMembersError(message) {
    var errorEl = $("members-error");
    if (!errorEl) return;
    errorEl.textContent = message;
    errorEl.hidden = false;
  }

  function clearMembersError() {
    var errorEl = $("members-error");
    if (!errorEl) return;
    errorEl.textContent = "";
    errorEl.hidden = true;
  }

  function renderMembersLogin() {
    membersCatalog = null;
    membersSeriesId = "";
    var login = $("members-login");
    var form = $("members-form");
    var area = $("members-area");
    var input = $("members-password");
    if (login) login.hidden = false;
    if (form) form.hidden = true;
    if (area) {
      area.hidden = true;
      area.replaceChildren();
    }
    if (input) input.value = "";
    clearMembersError();
  }

  function renderMembersForm() {
    var login = $("members-login");
    var form = $("members-form");
    var area = $("members-area");
    var input = $("members-password");
    if (login) login.hidden = true;
    if (form) form.hidden = false;
    if (area) {
      area.hidden = true;
      area.replaceChildren();
    }
    clearMembersError();
    if (input) input.focus();
  }

  function renderMembersArea() {
    var login = $("members-login");
    var form = $("members-form");
    var area = $("members-area");
    if (!area || !membersCatalog) return;
    if (login) login.hidden = true;
    if (form) form.hidden = true;
    clearMembersError();
    area.hidden = false;
    area.replaceChildren();

    var toolbar = el("div", { className: "members-toolbar" });
    if (membersSeriesId) {
      toolbar.append(el("button", {
        className: "members-back",
        text: "Back",
        attrs: { type: "button", id: "members-back" }
      }));
    }
    toolbar.append(el("button", {
      className: "members-logout",
      text: "Log out",
      attrs: { type: "button", id: "members-logout" }
    }));
    area.append(toolbar);

    var seriesList = Array.isArray(membersCatalog.series) ? membersCatalog.series : [];
    var activeSeries = seriesList.find(function (series) {
      return series && series.id === membersSeriesId;
    });

    if (activeSeries) {
      area.append(el("div", {
        className: "members-series-head",
        children: [
          el("h2", { text: activeSeries.title || "Untitled story" }),
          activeSeries.author ? el("p", { text: activeSeries.author }) : null
        ]
      }));
      var list = el("div", { className: "members-chapters" });
      (activeSeries.chapters || []).forEach(function (chapter) {
        list.append(membersChapterRow(activeSeries, chapter || {}));
      });
      area.append(list);
      return;
    }

    membersSeriesId = "";
    var grid = el("div", { className: "author-grid members-grid" });
    seriesList.forEach(function (series) {
      if (series) grid.append(membersTile(series));
    });
    area.append(grid);
  }

  function unlockMembers(password) {
    var api = membersApi();
    if (!api) {
      showMembersError("This browser can't unlock the page. Please use a current browser over https.");
      return Promise.resolve(false);
    }
    var request = password === undefined ? api.unlockCatalog() : api.unlockCatalog(password);
    return request.then(function (catalogData) {
      membersCatalog = catalogData && typeof catalogData === "object" ? catalogData : { series: [] };
      membersSeriesId = "";
      renderMembersArea();
      return true;
    }).catch(function (err) {
      if (err && err.code === "wrong-password") {
        showMembersError("That password didn't work. Please check it and try again.");
        var input = $("members-password");
        if (input) {
          input.select();
          input.focus();
        }
      } else if (err && err.code === "no-session") {
        renderMembersLogin();
      } else if (err && err.code === "unsupported") {
        showMembersError("This browser can't unlock the page. Please use a current browser over https.");
      } else {
        showMembersError("The members-only catalog could not be opened. Please try again.");
      }
      return false;
    });
  }

  function bindMembers() {
    if (page !== "home" || membersBound) return;
    membersBound = true;
    var login = $("members-login");
    var form = $("members-form");
    var area = $("members-area");
    if (login) {
      login.addEventListener("click", function () {
        renderMembersForm();
      });
    }
    if (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var input = $("members-password");
        var password = input ? input.value : "";
        if (!password) {
          showMembersError("Please enter the password.");
          if (input) input.focus();
          return;
        }
        unlockMembers(password);
      });
    }
    if (area) {
      area.addEventListener("click", function (event) {
        var logout = event.target.closest("#members-logout");
        if (logout) {
          var api = membersApi();
          if (api) api.logout();
          renderMembersLogin();
          return;
        }
        var back = event.target.closest("#members-back");
        if (back) {
          membersSeriesId = "";
          renderMembersArea();
          return;
        }
        var tile = event.target.closest("[data-members-series]");
        if (tile && membersCatalog) {
          membersSeriesId = tile.getAttribute("data-members-series") || "";
          renderMembersArea();
        }
      });
    }
    var api = membersApi();
    if (api && api.hasSession()) unlockMembers();
    else renderMembersLogin();
  }

  function authorTile(group) {
    var activeTile = Boolean(selectedAuthorSlug) && group.slug === selectedAuthorSlug;
    var meta = groupMetaText(group);
    return el("a", {
      className: "author-tile" + (activeTile ? " is-active" : ""),
      attrs: {
        href: "#author=" + encodeURIComponent(group.slug),
        title: group.author,
        "aria-label": group.author + ", " + meta,
        "aria-current": activeTile ? "true" : null
      },
      children: [
        avatarNode(group),
        el("span", { className: "author-tile-name", text: group.author }),
        el("span", { className: "author-tile-meta", text: meta })
      ]
    });
  }

  function authorStoryBlock(group, items) {
    var platform = sharedPlatform(items);
    var rows = el("div", {
      className: "author-series" + (items.length > 1 ? " is-multi" : "")
    });
    items.forEach(function (series) {
      rows.append(seriesRow(series, platform ? "" : platformKey(series)));
    });
    var head = [
      el("h3", { className: "author-name", text: group.author }),
      platform ? platformBadge(platform) : null
    ];
    wattpadUrls(items).forEach(function (url) {
      head.push(wattpadLink(url, "author-wattpad"));
    });
    groupHandles(group).forEach(function (handle) {
      head.push(el("p", { className: "author-handle", text: handle }));
    });
    return el("section", {
      className: "author-block",
      attrs: { "aria-label": group.author },
      children: [
        el("div", {
          className: "author-head",
          children: head
        }),
        rows
      ]
    });
  }

  function storiesHeading(group, title, metaText) {
    var children = [];
    if (group) {
      children.push(el("span", {
        className: "home-author-avatar",
        children: [avatarNode(group)]
      }));
    }
    var copy = [el("h2", { text: title })];
    if (metaText) copy.push(el("div", { className: "home-stories-meta", children: metaText }));
    children.push(el("div", { className: "home-stories-copy", children: copy }));
    return children;
  }

  function renderHomeStories(groups, needle) {
    var section = $("stories");
    var list = $("story-list");
    var empty = $("story-empty");
    var heading = $("stories-heading");
    var selected = selectedAuthorSlug ? findGroupBySlug(groups, selectedAuthorSlug) : null;
    var searching = Boolean(needle);
    var showStories = Boolean(selected) || showAllStories || searching;
    section.hidden = !showStories;
    list.replaceChildren();
    heading.replaceChildren();
    empty.hidden = true;
    empty.textContent = "";
    if (!showStories) return;

    var visibleGroups = groups.filter(function (group) {
      if (selected && group.slug !== selected.slug) return false;
      return groupMatchesHomeQuery(group, needle);
    });

    var storyCount = 0;
    visibleGroups.forEach(function (group) {
      var items = itemsForGroup(group).filter(function (series) {
        if (!needle) return true;
        if (normalize(group.author).indexOf(needle) !== -1) return true;
        if (groupHandles(group).some(function (handle) {
          return normalize(handle).indexOf(needle) !== -1;
        })) return true;
        return seriesMatchesHomeQuery(series, needle);
      });
      if (!items.length) return;
      storyCount += items.length;
      if (selected) {
        var rows = el("div", {
          className: "author-series" + (items.length > 1 ? " is-multi" : "")
        });
        items.forEach(function (series) {
          rows.append(seriesRow(series, sharedPlatform(items) ? "" : platformKey(series)));
        });
        list.append(rows);
      } else {
        list.append(authorStoryBlock(group, items));
      }
    });

    if (selected) {
      var meta = [el("span", { text: groupMetaText(selected) })];
      var platform = sharedPlatform(selected.items);
      if (platform) meta.push(platformBadge(platform));
      wattpadUrls(selected.items).forEach(function (url) {
        meta.push(wattpadLink(url, "author-wattpad"));
      });
      groupHandles(selected).forEach(function (handle) {
        meta.push(el("span", { className: "author-handle", text: handle }));
      });
      storiesHeading(selected, selected.author, meta).forEach(function (node) {
        heading.append(node);
      });
    } else if (searching) {
      storiesHeading(null, "Matching stories", [
        el("span", { text: storyCount === 1 ? "1 story" : storyCount + " stories" })
      ]).forEach(function (node) {
        heading.append(node);
      });
    } else {
      storiesHeading(null, "All stories", [
        el("span", { text: storyCount === 1 ? "1 story" : storyCount + " stories" })
      ]).forEach(function (node) {
        heading.append(node);
      });
    }

    if (!storyCount) {
      empty.hidden = false;
      if (searching) empty.textContent = "No stories match “" + homeQuery.trim() + "”.";
      else if (selectedAuthorSlug && !selected) empty.textContent = "That author is not in the catalog.";
      else empty.textContent = "No stories to show.";
    }
  }

  function renderHome() {
    var listed = listedSeries();
    var groups = homeGroups();
    var needle = homeNeedle();
    var grid = $("author-grid");
    var empty = $("author-empty");
    var visibleGroups = groups.filter(function (group) {
      return groupMatchesHomeQuery(group, needle);
    });
    grid.replaceChildren();
    visibleGroups.forEach(function (group) {
      grid.append(authorTile(group));
    });
    empty.hidden = visibleGroups.length > 0;
    empty.textContent = visibleGroups.length ? "" : (needle ? "No authors match “" + homeQuery.trim() + "”." : "No authors to show.");

    var authorCount = needle ? visibleGroups.length : groups.length;
    var storyCount = needle
      ? visibleGroups.reduce(function (sum, group) { return sum + group.items.length; }, 0)
      : listed.length;
    $("story-count").textContent = authorCount + (authorCount === 1 ? " author" : " authors")
      + " · " + storyCount + (storyCount === 1 ? " story" : " stories");
    $("site-title").textContent = catalog.site_title || "Story Reader";
    $("site-description").textContent = catalog.description || "";
    document.title = catalog.site_title || "Story Reader";

    var showAll = $("show-all-stories");
    if (showAll) {
      showAll.setAttribute("aria-pressed", showAllStories ? "true" : "false");
      showAll.textContent = showAllStories ? "Hide all stories" : "Show all stories";
    }

    renderHomeStories(groups, needle);

    if (homeScrollPending) {
      homeScrollPending = false;
      window.requestAnimationFrame(function () {
        var stories = $("stories");
        if (stories && !stories.hidden) {
          stories.scrollIntoView({
            block: "start",
            behavior: prefersReducedMotion() ? "auto" : "smooth"
          });
        }
      });
    }
  }

  function bindHome() {
    if (homeBound) return;
    homeBound = true;
    applyHomeHash();
    if (selectedAuthorSlug || showAllStories) homeScrollPending = true;

    var search = $("home-search");
    if (search) {
      search.addEventListener("input", function (event) {
        homeQuery = event.target.value;
        renderHome();
      });
    }

    var showAll = $("show-all-stories");
    if (showAll) {
      showAll.addEventListener("click", function () {
        setHomeHash(showAllStories ? "" : "all");
      });
    }

    var back = document.querySelector(".back-to-authors");
    if (back) {
      back.addEventListener("click", function (event) {
        event.preventDefault();
        homeQuery = homeQuery;
        setHomeHash("authors");
        window.scrollTo({
          top: 0,
          behavior: prefersReducedMotion() ? "auto" : "smooth"
        });
      });
    }

    var storyList = $("story-list");
    if (storyList) {
      storyList.addEventListener("click", function (event) {
        var button = event.target.closest("[data-series-toggle]");
        if (!button || !catalog) return;
        var seriesId = button.getAttribute("data-series-toggle");
        var series = catalog.series.find(function (item) { return item.id === seriesId; });
        if (!series) return;
        toggleSeriesRead(series);
        renderHome();
        var next = storyList.querySelector('[data-series-toggle="' + seriesId + '"]');
        if (next) next.focus();
      });
    }

    window.addEventListener("hashchange", function () {
      if (page !== "home" || !catalog) return;
      var parsed = applyHomeHash();
      homeScrollPending = Boolean(parsed.stories && (parsed.slug || parsed.all));
      renderHome();
      if (parsed.slug === "" && !parsed.all && String(location.hash || "").replace(/^#/, "") === "authors") {
        window.scrollTo({
          top: 0,
          behavior: prefersReducedMotion() ? "auto" : "smooth"
        });
      }
    });
  }

  function syncFilterButtons() {
    document.querySelectorAll("[data-filter]").forEach(function (button) {
      button.setAttribute("aria-pressed", button.getAttribute("data-filter") === filter ? "true" : "false");
    });
  }

  function renderReader() {
    var progress = progressOf(active);
    var percent = progress.total ? Math.round((progress.read / progress.total) * 100) : 0;
    $("series-kicker").textContent = active.author_handle || active.author || "";
    $("series-title").textContent = active.title || "Untitled story";
    renderSeriesBadges();
    $("series-description").textContent = active.description || "";
    $("progress-label").textContent = progressText(progress);
    var track = $("progress-track");
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", String(progress.total));
    track.setAttribute("aria-valuenow", String(progress.read));
    $("progress-bar").style.width = percent + "%";

    var authorLink = $("author-link");
    if (isHttp(active.author_url)) {
      authorLink.hidden = false;
      authorLink.href = active.author_url;
      authorLink.setAttribute("target", "_blank");
      authorLink.setAttribute("rel", "noopener noreferrer");
      authorLink.textContent = (active.author_handle || active.author || "Author") + " on " + authorPlatformName(active);
    } else {
      authorLink.hidden = true;
      authorLink.removeAttribute("href");
    }

    var wattpad = $("wattpad-link");
    if (isHttp(active.wattpad_url)) {
      if (!wattpad) {
        wattpad = wattpadLink(active.wattpad_url, "button");
        wattpad.id = "wattpad-link";
        authorLink.insertAdjacentElement("afterend", wattpad);
      }
      wattpad.hidden = false;
      wattpad.href = active.wattpad_url;
    } else if (wattpad) {
      wattpad.hidden = true;
      wattpad.removeAttribute("href");
    }

    var next = active.ordered.find(function (chapter) {
      return !isRead(active.id, chapter.id);
    });
    var continueButton = $("continue");
    continueButton.disabled = !next;
    continueButton.textContent = next ? "Continue reading" : (progress.total ? "All caught up" : "No chapters");
    continueButton.title = next ? "Jump to the earliest unread chapter" : "";
    syncSeriesToggle(ensureSeriesToggle(), active);

    var counts = tally();
    $("count-all").textContent = String(counts.all);
    $("count-unread").textContent = String(counts.unread);
    $("count-read").textContent = String(counts.read);
    syncFilterButtons();
    renderChapters();
    document.title = (active.title || "Story") + " · " + (catalog.site_title || "Story Reader");
    var description = document.querySelector('meta[name="description"]');
    if (description && active.description) description.setAttribute("content", active.description);
  }

  function renderChapters() {
    var chapters = visibleChapters();
    var total = active.ordered.length;
    var host = $("chapters");
    var empty = $("empty");
    host.replaceChildren();

    var filtering = filter !== "all" || normalize(query);
    $("result-count").textContent = !filtering
      ? chapterCountText(total)
      : "Showing " + chapters.length + " of " + total;

    if (!chapters.length) {
      empty.hidden = false;
      if (normalize(query)) empty.textContent = "No chapters match “" + query.trim() + "”.";
      else if (filter === "unread") empty.textContent = "No unread chapters.";
      else if (filter === "read") empty.textContent = "No chapters marked read yet.";
      else empty.textContent = "This story has no chapters yet.";
      return;
    }

    empty.hidden = true;
    chapters.forEach(function (chapter, index) {
      host.append(renderChapter(chapter, index));
    });
  }

  function addMeta(meta, node) {
    if (meta.childNodes.length) {
      meta.append(el("span", { className: "sep", text: "·", attrs: { "aria-hidden": "true" } }));
    }
    meta.append(node);
  }

  function renderChapter(chapter, displayIndex) {
    var read = isRead(active.id, chapter.id);
    var words = positiveCount(chapter.word_count);
    var pages = chapterImageUrls(chapter);
    var meta = el("p", { className: "meta" });
    var published = formatDate(chapter.published_date);
    if (published) addMeta(meta, el("time", { text: published, attrs: { datetime: chapter.published_date } }));
    if (words) {
      addMeta(meta, el("span", { text: words.toLocaleString("en-US") + " words" }));
      addMeta(meta, el("span", {
        text: "~" + readingMinutes(words) + " min read",
        attrs: { title: "Estimated at " + WORDS_PER_MINUTE + " words per minute" }
      }));
    } else if (pages.length) {
      addMeta(meta, el("span", { text: pageCountText(pages.length) }));
    }

    var kicker = el("p", { className: "chapter-kicker" });
    kicker.append(document.createTextNode("Chapter " + chapter.number));
    if (read) kicker.append(el("span", { className: "read-flag", text: "Read" }));

    var caption = typeof chapter.caption === "string" ? chapter.caption.trim() : "";
    var link = isHttp(chapter.url)
      ? el("a", {
          className: "read-link",
          text: "Read on " + platformName(active),
          attrs: { href: chapter.url, target: "_blank", rel: "noopener noreferrer" }
        })
      : el("span", { className: "read-link", text: "Link unavailable" });
    // Optional per-chapter mirror. Series-level wattpad_url stays the story link
    // beside the author. Wattpad series already label chapter.url as Wattpad.
    var wattpadChapter = !isWattpad(active) && isHttp(chapter.wattpad_url)
      ? el("a", {
          className: "read-link",
          text: "Read on Wattpad",
          attrs: { href: chapter.wattpad_url, target: "_blank", rel: "noopener noreferrer" }
        })
      : null;
    // Hosted copies exist for every cataloged series, including the
    // remaining authors added after the earlier Wattpad and Ronsy batch.
    var hostedSeries = {
      "boringbattlecry-x-articles": true,
      "wattpad-legyarn-the-girl-who-noticed": true,
      "legyarn6480-little-hogwarts-adventures": true,
      "wattpad-nomoontwo-draconia-malfoy-and-the-boy-who-said-no": true,
      "gremfoid-gremfoids-cartoons": true,
      "kamikazeeai-art-cartoons": true,
      "wattpad-lazandlaffi-draconia-malfoy-the-snake-and-the-lion": true,
      "wattpad-mattredegar-the-price-of-bravery": true,
      "mattredegar-a-different-kind-of-bravery": true,
      "mattredegar-an-orphan-among-vipers": true,
      "wattpad-outlauzhe-the-golden-stag-the-silver-peacook-year-one-pride": true,
      "wattpad-rdiavolos-harry-potter-and-the-caged-snake-a-malfoid": true,
      "wattpad-geagaia-harry-potter-and-the-girl-among-the-snakes": true,
      "wattpad-tintillor-harry-potter-and-the-emerald-sisters": true,
      "wattpad-fiction8619-a-world-where-we-never-existed": true,
      "wattpad-fiction8619-where-love-takes-root": true,
      "wattpad-fiction8619-the-porcelain-princess-and-the-master-of-death": true,
      "wattpad-fiction8619-taste-like-you": true,
      "wattpad-fiction8619-untold-tales-the-hotter-side-of-hogwarts": true,
      "wattpad-fiction8619-blush-first-kiss-later-18": true,
      "wattpad-fiction8619-the-arcana-between-us": true,
      "wattpad-kanzaki_nami-the-star-that-guides-the-boy-who-lived": true,
      "wattpad-kanzaki_nami-wizard-chess-on-my-mind": true,
      "wattpad-gregorylemon-the-forgotten-one-remembers": true,
      "wattpad-marfigdan-the-lion-and-the-serpent-a-harry-potter-fanfic": true,
      "wattpad-marfigdan-the-lion-and-the-serpent-a-value-of-blood-a-harry": true,
      "luckhaver-the-long-game": true,
      "eolmittnacht-ronsy": true,
      "dkong0128-harry-draconia": true,
      "dkong0128-ron-pansy": true,
      "dkong0128-hermione-viktor": true,
      "dkong0128-ginny": true,
      "ao3-sketchie71-the-girl-who-loved": true,
      "cliffc27812-cliffs-comics": true,
      "cristotheranger-harry-potter-and-his-first-year-of-marriage": true,
      "cristotheranger-harry-potter-and-his-honeymoon": true,
      "cristotheranger-harry-potter-and-his-wedding-day": true,
      "iampadg-i-should-be-so-lucky": true,
      "iampadg-the-dark-mark": true,
      "plasticskillet-harry-potter-and-the-serpents-heart": true,
      "plasticskillet-practical-self-defense-for-young-wizards": true,
      "shamasharan-defence-against-the-dark-arts": true,
      "shamasharan-dracena-malfoid-serial": true,
      "shamasharan-great-american-vacation": true,
      "storiesforroad-holly-potter": true,
      "veydrick-love-at-second-sight": true,
      "wattpad-neilcell-but-i-am-the-chosen-one": true,
      "wattpad-neilcell-malfoid-accepts-the-yule-ball-invitation-pansy": true,
      "wattpad-neilcell-malfoid-confronts-dumbledore-on-the-astronomy": true,
      "wattpad-neilcell-malfoid-in-the-chamber-basilisk-battle": true,
      "wattpad-neilcell-sectumsempra-on-her-heart": true,
      "wattpad-nomdyplume-enthralled-at-the-ball": true,
      "wattpad-nomdyplume-greens-for-the-gold": true,
      "wattpad-nomdyplume-lessons-my-dada-professors-taught-me": true,
      "wattpad-nomdyplume-malfoids-from-another-world": true,
      "wattpad-nomdyplume-my-father-must-never-hear-about-this": true,
      "wattpad-nomdyplume-not-a-story-the-galleon-landed-on-tails": true,
      "wattpad-nomdyplume-snake-charmer": true,
      "dodgerwing-flirt-story": true,
      "wattpad-rickhfox-harry-potter-and-the-serpents-lessons": true,
      "wattpad-storyportaltech-dracaena-malfoy-and-the-pureblood-murders": true,
      "wattpad-storyportaltech-dracaena-malfoy-and-the-magicians-diary": true,
      "bsgoodwin82-the-road-called-alone": true
    };
    var hostedChapter = hostedSeries[active.id]
      ? el("a", {
          className: "read-link",
          text: "Read here",
          attrs: { href: "../../read/" + encodeURIComponent(chapter.id) + "/" }
        })
      : null;

    var body = el("div", {
      className: "chapter-body",
      children: [
        kicker,
        el("h2", { className: "chapter-title", text: chapter.title || "Untitled chapter", attrs: { id: "title-" + chapter.id, tabindex: "-1" } }),
        meta.childNodes.length ? meta : null,
        caption ? el("p", { className: "caption", text: caption }) : null,
        el("div", {
          className: "chapter-actions",
          children: [
            el("button", {
              className: "read-toggle",
              text: read ? "Mark as unread" : "Mark as read",
              attrs: {
                type: "button",
                id: "toggle-" + chapter.id,
                "data-toggle": chapter.id,
                "aria-pressed": read ? "true" : "false"
              }
            }),
            hostedChapter,
            link,
            wattpadChapter
          ]
        })
      ]
    });

    // A long hosted comic archive cannot paint every panel on the chapter list.
    // Kamikazee's 906 cartoons keep full local pages on the reader, and the
    // series list shows a lazy-loaded cover thumbnail instead.
    var showGallery = pages.length && active.id !== "kamikazeeai-art-cartoons";
    return el("article", {
      className: showGallery ? "chapter is-comic" : "chapter",
      attrs: {
        id: "chapter-" + chapter.id,
        "data-read": read ? "true" : "false",
        "data-chapter": chapter.id
      },
      children: showGallery ? [body, comicGallery(chapter, pages, displayIndex)] : [coverNode(chapter), body]
    });
  }

  function comicGallery(chapter, urls, displayIndex) {
    var gallery = el("div", { className: "comic-pages" });
    var title = chapter.title || "Comic";
    urls.forEach(function (url, index) {
      var alt = urls.length > 1
        ? title + ", page " + (index + 1) + " of " + urls.length
        : title;
      var image = el("img", {
        className: "comic-page",
        attrs: {
          src: url,
          alt: alt,
          loading: displayIndex > 1 || index > 0 ? "lazy" : "eager",
          decoding: "async",
          referrerpolicy: isHttp(url) ? "no-referrer" : null
        }
      });
      image.addEventListener("error", function () {
        image.replaceWith(el("p", {
          className: "comic-missing",
          text: "Page " + (index + 1) + " could not be loaded."
        }));
      });
      gallery.append(image);
    });
    return gallery;
  }

  function coverNode(chapter) {
    var frame = el("div", { className: "cover-frame", attrs: { "aria-hidden": "true" } });
    if (isImageSrc(chapter.cover_url)) {
      var image = el("img", {
        className: "cover",
        attrs: {
          src: resolveImageSrc(chapter.cover_url),
          alt: "",
          loading: active.id === "kamikazeeai-art-cartoons" || chapter.number > 4 ? "lazy" : "eager",
          decoding: "async"
        }
      });
      image.addEventListener("error", function () {
        frame.replaceChildren(coverFallback(chapter));
      });
      frame.append(image);
    } else {
      frame.append(coverFallback(chapter));
    }
    return frame;
  }

  function coverFallback(chapter) {
    return el("div", { className: "cover-fallback", text: String(chapter.number) });
  }

  function showChapter(chapter) {
    if (!matchesQuery(chapter) || !matchesFilter(chapter)) {
      filter = "all";
      query = "";
      $("search").value = "";
    }
    renderReader();
    var token = ++highlightToken;
    window.requestAnimationFrame(function () {
      var card = $("chapter-" + chapter.id);
      var title = $("title-" + chapter.id);
      if (!card || !title) return;
      document.querySelectorAll(".chapter.is-current").forEach(function (node) {
        node.classList.remove("is-current");
      });
      card.classList.add("is-current");
      var root = document.documentElement;
      var previous = root.style.scrollBehavior;
      root.style.scrollBehavior = "auto";
      card.scrollIntoView({ block: "start" });
      root.style.scrollBehavior = previous;
      title.focus({ preventScroll: true });
      window.setTimeout(function () {
        if (token === highlightToken) card.classList.remove("is-current");
      }, 4000);
    });
  }

  function toggleRead(chapterId) {
    var bucket = readState[active.id] || (readState[active.id] = {});
    if (bucket[chapterId]) delete bucket[chapterId];
    else bucket[chapterId] = true;
    if (!Object.keys(bucket).length) delete readState[active.id];
    saveRead();
    renderReader();
    var toggle = $("toggle-" + chapterId);
    if (toggle) toggle.focus();
    else {
      var fallback = document.querySelector('[data-filter="' + filter + '"]');
      if (fallback) fallback.focus();
    }
  }

  function bindSeries() {
    if (bound) return;
    bound = true;

    $("chapters").addEventListener("click", function (event) {
      var button = event.target.closest("[data-toggle]");
      if (!button || !active) return;
      toggleRead(button.getAttribute("data-toggle"));
    });

    document.querySelectorAll("[data-filter]").forEach(function (button) {
      button.addEventListener("click", function () {
        filter = button.getAttribute("data-filter");
        renderReader();
      });
    });

    $("search").addEventListener("input", function (event) {
      query = event.target.value;
      renderChapters();
      var counts = tally();
      $("count-all").textContent = String(counts.all);
      $("count-unread").textContent = String(counts.unread);
      $("count-read").textContent = String(counts.read);
    });

    var sortControl = $("sort");
    sortControl.value = sort;
    sortControl.addEventListener("change", function (event) {
      sort = event.target.value === "oldest" ? "oldest" : "newest";
      renderChapters();
    });

    $("continue").addEventListener("click", function () {
      var next = active.ordered.find(function (chapter) {
        return !isRead(active.id, chapter.id);
      });
      if (next) showChapter(next);
    });

    var seriesToggle = ensureSeriesToggle();
    if (seriesToggle) {
      seriesToggle.addEventListener("click", function () {
        if (!active) return;
        toggleSeriesRead(active);
        renderReader();
        seriesToggle.focus();
      });
    }
  }

  function ensureSeriesToggle() {
    var existing = $("series-read-toggle");
    if (existing) return existing;
    var actions = document.querySelector(".reader-actions");
    if (!actions) return null;
    var button = el("button", {
      className: "button",
      text: "Toggle read/unread all",
      attrs: {
        type: "button",
        id: "series-read-toggle",
        "aria-pressed": "false"
      }
    });
    actions.append(button);
    return button;
  }

  function prepareCatalog(data) {
    catalog = data;
    catalog.series.forEach(function (series, index) {
      if (!series.id) series.id = "series-" + (index + 1);
      series.id = String(series.id);
      var chapters = Array.isArray(series.chapters) ? series.chapters.filter(function (chapter) {
        return chapter && typeof chapter === "object";
      }) : [];
      series.ordered = withNumbers(chapters, preservesCatalogOrder(series));
    });
  }

  function showPage() {
    setStatus("");
    var app = $("app");
    if (app) app.hidden = false;
  }

  function openSeries() {
    var requested = seriesIdFromLocation();
    active = catalog.series.find(function (series) { return series.id === requested; }) || null;
    if (!active) {
      setStatus("No story in this folder is listed in the catalog. Return to All Stories and open a story from there.", true);
      return;
    }
    bindSeries();
    renderReader();
    showPage();
    if (location.hash === "#continue") {
      var next = active.ordered.find(function (chapter) {
        return !isRead(active.id, chapter.id);
      });
      if (next) showChapter(next);
    }
  }

  function renderSeriesBadges() {
    var existing = $("series-badges");
    if (existing) existing.remove();
    var items = seriesBadgeNodes(active);
    if (!items.length) return;
    $("series-title").insertAdjacentElement("afterend", el("div", {
      className: "series-badges",
      attrs: { id: "series-badges" },
      children: items
    }));
  }

  function refresh() {
    readState = loadRead();
    if (!catalog) return;
    if (page === "home") {
      renderHome();
      if (membersCatalog) renderMembersArea();
    } else if (active) renderReader();
  }

  initTheme();
  bindMembers();

  function loadJson(url) {
    return fetch(url).then(function (response) {
      if (!response.ok) throw new Error("Request failed");
      return response.json();
    });
  }

  var catalogRequest = loadJson(catalogUrl);
  var avatarRequest = page === "home"
    ? loadJson("data/avatars.json").catch(function () { return {}; })
    : Promise.resolve({});

  Promise.all([catalogRequest, avatarRequest])
    .then(function (results) {
      var data = results[0];
      avatars = results[1] && typeof results[1] === "object" ? results[1] : {};
      if (!data || !Array.isArray(data.series) || !data.series.length) {
        throw new Error("Catalog is empty");
      }
      prepareCatalog(data);
      if (page === "series") openSeries();
      else {
        bindHome();
        renderHome();
        showPage();
      }
    })
    .catch(function () {
      setStatus("Could not load the catalog. Serve this site over HTTP from the repository root and reload.", true);
    });

  window.addEventListener("pageshow", function (event) {
    if (event.persisted) refresh();
  });
})();
