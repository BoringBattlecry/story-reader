(function () {
  "use strict";

  var THEME_KEY = "story-reader.theme";
  var READ_KEY = "story-reader.read";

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

  function applyTheme(theme, persist) {
    var dark = theme === "dark";
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
    var toggle = document.getElementById("theme-toggle");
    if (toggle) {
      toggle.setAttribute("aria-pressed", dark ? "true" : "false");
      toggle.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
    }
    var label = document.getElementById("theme-label");
    if (label) label.textContent = dark ? "Light theme" : "Dark theme";
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#141210" : "#f4efe6");
    if (persist) storageSet(THEME_KEY, dark ? "dark" : "light");
  }

  function loadRead() {
    try {
      var parsed = JSON.parse(storageGet(READ_KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (error) {
      return {};
    }
  }

  function isRead(seriesId, chapterId) {
    var state = loadRead();
    return Boolean(state[seriesId] && state[seriesId][chapterId]);
  }

  function setRead(seriesId, chapterId, read) {
    var state = loadRead();
    var bucket = state[seriesId] || (state[seriesId] = {});
    if (read) bucket[chapterId] = true;
    else delete bucket[chapterId];
    if (!Object.keys(bucket).length) delete state[seriesId];
    storageSet(READ_KEY, JSON.stringify(state));
  }

  function syncReadButton() {
    var button = document.getElementById("read-toggle");
    var seriesId = document.body.getAttribute("data-series");
    var chapterId = document.body.getAttribute("data-chapter");
    if (!button || !seriesId || !chapterId) return;
    var read = isRead(seriesId, chapterId);
    button.setAttribute("aria-pressed", read ? "true" : "false");
    button.textContent = read ? "Mark as unread" : "Mark as read";
  }

  applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light", false);

  var toggle = document.getElementById("theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next, true);
    });
  }

  var media = window.matchMedia("(prefers-color-scheme: dark)");
  var onChange = function (event) {
    if (storageGet(THEME_KEY)) return;
    applyTheme(event.matches ? "dark" : "light", false);
  };
  if (media.addEventListener) media.addEventListener("change", onChange);

  var readButton = document.getElementById("read-toggle");
  if (readButton) {
    syncReadButton();
    readButton.addEventListener("click", function () {
      var seriesId = document.body.getAttribute("data-series");
      var chapterId = document.body.getAttribute("data-chapter");
      if (!seriesId || !chapterId) return;
      setRead(seriesId, chapterId, !isRead(seriesId, chapterId));
      syncReadButton();
    });
  }
})();
