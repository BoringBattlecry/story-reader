(function () {
  "use strict";

  var THEME_KEY = "story-reader.theme";
  var READ_KEY = "story-reader.read";
  var WORDS_PER_MINUTE = 230;

  var page = document.body.getAttribute("data-page");
  var catalogUrl = document.body.getAttribute("data-catalog") || "data/series.json";
  var catalog = null;
  var active = null;
  var readState = loadRead();
  var filter = "all";
  var sort = "oldest";
  var query = "";
  var highlightToken = 0;
  var bound = false;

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

  function readingMinutes(words) {
    return Math.max(1, Math.round(words / WORDS_PER_MINUTE));
  }

  function sourceLabel(type) {
    if (type === "x-articles") return "X Articles";
    if (!type) return "Series";
    return String(type).replace(/-/g, " ");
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

  // Chapter numbers follow publication order and stay put when the list is re-sorted.
  // A Different Kind of Bravery is already in part order. Part 2 is dated a day
  // before Part 1, so that series must keep the catalog sequence.
  function preservesCatalogOrder(seriesId) {
    return seriesId === "mattredegar-a-different-kind-of-bravery";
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

  function groupSeries(series) {
    var groups = [];
    var map = new Map();
    series.forEach(function (item) {
      var author = item.author || "Independent";
      var handle = item.author_handle || "";
      var key = author + "\n" + handle;
      if (!map.has(key)) {
        var group = { author: author, handle: handle, items: [] };
        map.set(key, group);
        groups.push(group);
      }
      map.get(key).items.push(item);
    });
    return groups;
  }

  function coverUrl(series) {
    var found = "";
    (series.ordered || []).some(function (chapter) {
      if (isHttp(chapter.cover_url)) {
        found = chapter.cover_url;
        return true;
      }
      return false;
    });
    return found;
  }

  function storyCard(series) {
    var progress = progressOf(series);
    var percent = progress.total ? Math.round((progress.read / progress.total) * 100) : 0;
    var title = series.title || "Untitled story";
    var cover = coverUrl(series);
    var image = null;
    if (cover) {
      image = el("img", {
        className: "cover",
        attrs: { src: cover, alt: "", loading: "lazy", decoding: "async" }
      });
      image.addEventListener("error", function () {
        if (image.parentNode) image.parentNode.remove();
      });
    }
    return el("article", {
      className: "story-card",
      children: [
        cover ? el("div", { className: "cover-frame", attrs: { "aria-hidden": "true" }, children: [image] }) : null,
        el("div", {
          className: "story-card-body",
          children: [
            el("p", { className: "series-kicker", text: sourceLabel(series.source_type) }),
            el("h3", {
              className: "story-title",
              children: [
                el("a", {
                  text: title,
                  attrs: {
                    href: seriesHref(series.id),
                    "aria-label": title + ", " + chapterCountText(progress.total)
                  }
                })
              ]
            }),
            el("p", { className: "byline", text: series.author_handle || series.author || "" }),
            series.description ? el("p", { className: "summary", text: series.description }) : null,
            el("p", {
              className: "stats",
              children: [
                el("span", { text: chapterCountText(progress.total) }),
                el("span", { className: "stats-progress", text: progressText(progress) })
              ]
            }),
            el("span", {
              className: "mini-track",
              attrs: { "aria-hidden": "true" },
              children: [el("span", { className: "mini-bar", attrs: { style: "width: " + percent + "%" } })]
            })
          ]
        })
      ]
    });
  }

  function renderHome() {
    var list = $("story-list");
    var groups = groupSeries(catalog.series);
    var grouped = catalog.series.length > 1;
    list.replaceChildren();
    if (!grouped) {
      var grid = el("div", { className: "story-grid" });
      catalog.series.forEach(function (series) {
        grid.append(storyCard(series));
      });
      list.append(grid);
    } else {
      groups.forEach(function (group) {
        var cards = el("div", { className: "story-grid" });
        group.items.forEach(function (series) {
          cards.append(storyCard(series));
        });
        list.append(el("section", {
          className: "author-group",
          attrs: { "aria-label": group.author },
          children: [
            el("h3", { className: "author-name", text: group.author }),
            group.handle ? el("p", { className: "author-handle", text: group.handle }) : null,
            cards
          ]
        }));
      });
    }
    var count = catalog.series.length;
    $("story-count").textContent = count === 1 ? "1 story" : count + " stories";
    $("site-title").textContent = catalog.site_title || "Story Reader";
    $("site-description").textContent = catalog.description || "";
    document.title = catalog.site_title || "Story Reader";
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
      authorLink.textContent = (active.author_handle || active.author || "Author") + " on X";
    } else {
      authorLink.hidden = true;
      authorLink.removeAttribute("href");
    }

    var next = active.ordered.find(function (chapter) {
      return !isRead(active.id, chapter.id);
    });
    var continueButton = $("continue");
    continueButton.disabled = !next;
    continueButton.textContent = next ? "Continue reading" : (progress.total ? "All caught up" : "No chapters");
    continueButton.title = next ? "Jump to the earliest unread chapter" : "";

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
    chapters.forEach(function (chapter) {
      host.append(renderChapter(chapter));
    });
  }

  function addMeta(meta, node) {
    if (meta.childNodes.length) {
      meta.append(el("span", { className: "sep", text: "·", attrs: { "aria-hidden": "true" } }));
    }
    meta.append(node);
  }

  function renderChapter(chapter) {
    var read = isRead(active.id, chapter.id);
    var words = positiveCount(chapter.word_count);
    var meta = el("p", { className: "meta" });
    var published = formatDate(chapter.published_date);
    if (published) addMeta(meta, el("time", { text: published, attrs: { datetime: chapter.published_date } }));
    if (words) {
      addMeta(meta, el("span", { text: words.toLocaleString("en-US") + " words" }));
      addMeta(meta, el("span", {
        text: "~" + readingMinutes(words) + " min read",
        attrs: { title: "Estimated at " + WORDS_PER_MINUTE + " words per minute" }
      }));
    }

    var kicker = el("p", { className: "chapter-kicker" });
    kicker.append(document.createTextNode("Chapter " + chapter.number));
    if (read) kicker.append(el("span", { className: "read-flag", text: "Read" }));

    var caption = typeof chapter.caption === "string" ? chapter.caption.trim() : "";
    var link = isHttp(chapter.url)
      ? el("a", {
          className: "read-link",
          text: "Read on X",
          attrs: { href: chapter.url, target: "_blank", rel: "noopener noreferrer" }
        })
      : el("span", { className: "read-link", text: "Link unavailable" });

    return el("article", {
      className: "chapter",
      attrs: {
        id: "chapter-" + chapter.id,
        "data-read": read ? "true" : "false",
        "data-chapter": chapter.id
      },
      children: [
        coverNode(chapter),
        el("div", {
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
                link
              ]
            })
          ]
        })
      ]
    });
  }

  function coverNode(chapter) {
    var frame = el("div", { className: "cover-frame", attrs: { "aria-hidden": "true" } });
    if (isHttp(chapter.cover_url)) {
      var image = el("img", {
        className: "cover",
        attrs: {
          src: chapter.cover_url,
          alt: "",
          loading: chapter.number > 4 ? "lazy" : "eager",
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

    $("sort").addEventListener("change", function (event) {
      sort = event.target.value === "newest" ? "newest" : "oldest";
      renderChapters();
    });

    $("continue").addEventListener("click", function () {
      var next = active.ordered.find(function (chapter) {
        return !isRead(active.id, chapter.id);
      });
      if (next) showChapter(next);
    });
  }

  function prepareCatalog(data) {
    catalog = data;
    catalog.series.forEach(function (series, index) {
      if (!series.id) series.id = "series-" + (index + 1);
      series.id = String(series.id);
      var chapters = Array.isArray(series.chapters) ? series.chapters.filter(function (chapter) {
        return chapter && typeof chapter === "object";
      }) : [];
      series.ordered = withNumbers(chapters, preservesCatalogOrder(series.id));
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
  }

  function refresh() {
    readState = loadRead();
    if (!catalog) return;
    if (page === "home") renderHome();
    else if (active) renderReader();
  }

  initTheme();

  fetch(catalogUrl)
    .then(function (response) {
      if (!response.ok) throw new Error("Catalog request failed");
      return response.json();
    })
    .then(function (data) {
      if (!data || !Array.isArray(data.series) || !data.series.length) {
        throw new Error("Catalog is empty");
      }
      prepareCatalog(data);
      if (page === "series") openSeries();
      else {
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
