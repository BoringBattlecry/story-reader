/* Story Reader: members-only pages and catalog.
   Encrypted data is AES-256-GCM ciphertext; key = PBKDF2-SHA256(password, salt, iter).
   Decryption happens in the browser only.
   The password is remembered for the browser session in sessionStorage["story-reader.locked-pass"].

   Reading pages: <script type="application/json" id="locked-payload"> holds the encrypted page content.
   Front page: window.StoryReaderLocked.unlockCatalog(password) fetches and decrypts data/locked.enc.json.
     - unlockCatalog(password) -> Promise<catalog>; stores the password for the session on success,
       rejects with an error whose code is "wrong-password" on failure.
     - unlockCatalog() with no argument uses the remembered session password (rejects with code
       "no-session" if none is stored).
     - StoryReaderLocked.hasSession(), StoryReaderLocked.logout(), StoryReaderLocked.decryptEnvelope(envelope, password). */
(function () {
  "use strict";

  var PASS_KEY = "story-reader.locked-pass";
  var READ_KEY = "story-reader.read";

  function sessionGet() {
    try { return sessionStorage.getItem(PASS_KEY); } catch (e) { return null; }
  }
  function sessionSet(value) {
    try { sessionStorage.setItem(PASS_KEY, value); } catch (e) {}
  }
  function sessionClear() {
    try { sessionStorage.removeItem(PASS_KEY); } catch (e) {}
  }

  function fail(code, message) {
    var err = new Error(message || code);
    err.code = code;
    return err;
  }

  function fromBase64(text) {
    var binary = atob(text);
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes;
  }

  function decryptEnvelope(envelope, password) {
    var subtle = window.crypto && window.crypto.subtle;
    if (!subtle) return Promise.reject(fail("unsupported", "WebCrypto is not available"));
    var encoder = new TextEncoder();
    return subtle.importKey("raw", encoder.encode(password), "PBKDF2", false, ["deriveKey"]).then(function (baseKey) {
      return subtle.deriveKey(
        { name: "PBKDF2", salt: fromBase64(envelope.salt), iterations: envelope.iter, hash: "SHA-256" },
        baseKey,
        { name: "AES-GCM", length: 256 },
        false,
        ["decrypt"]
      );
    }).then(function (key) {
      return subtle.decrypt({ name: "AES-GCM", iv: fromBase64(envelope.iv) }, key, fromBase64(envelope.ct));
    }).then(function (plain) {
      return new TextDecoder("utf-8").decode(plain);
    }, function () {
      throw fail("wrong-password", "Wrong password");
    });
  }

  function catalogUrl() {
    var script = document.querySelector('script[src$="assets/locked.js"]');
    if (script) return new URL("../data/locked.enc.json", new URL(script.getAttribute("src"), location.href)).href;
    return new URL("data/locked.enc.json", location.href).href;
  }

  function unlockCatalog(password) {
    var automatic = password === undefined || password === null;
    if (automatic) {
      password = sessionGet();
      if (!password) return Promise.reject(fail("no-session", "No saved password"));
    }
    return fetch(catalogUrl(), { cache: "no-cache" }).then(function (response) {
      if (!response.ok) throw fail("unavailable", "Catalog unavailable");
      return response.json();
    }).then(function (envelope) {
      return decryptEnvelope(envelope, password);
    }).then(function (text) {
      var catalog = JSON.parse(text);
      sessionSet(password);
      return catalog;
    }, function (err) {
      if (automatic && err && err.code === "wrong-password") sessionClear();
      throw err;
    });
  }

  window.StoryReaderLocked = {
    unlockCatalog: unlockCatalog,
    decryptEnvelope: decryptEnvelope,
    hasSession: function () { return Boolean(sessionGet()); },
    logout: sessionClear,
    sessionKey: PASS_KEY
  };

  // ---- Reading page ----
  var payloadEl = document.getElementById("locked-payload");
  var gate = document.getElementById("locked-gate");
  var form = document.getElementById("locked-form");
  var input = document.getElementById("locked-password");
  var button = document.getElementById("locked-submit");
  var errorEl = document.getElementById("locked-error");
  var content = document.getElementById("locked-content");
  if (!payloadEl || !gate || !form || !input || !content) return;

  var payload;
  try {
    payload = JSON.parse(payloadEl.textContent);
  } catch (e) {
    showError("This page's content could not be read.");
    return;
  }

  function showError(message) {
    if (!errorEl) return;
    errorEl.textContent = message;
    errorEl.hidden = false;
  }
  function clearError() {
    if (!errorEl) return;
    errorEl.textContent = "";
    errorEl.hidden = true;
  }

  function storageGet(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function storageSet(key, value) {
    try { localStorage.setItem(key, value); } catch (e) {}
  }
  function loadRead() {
    try {
      var parsed = JSON.parse(storageGet(READ_KEY) || "{}");
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (e) {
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

  // The "Mark as read" button arrives with the decrypted content, so bind it here.
  // Same storage format as read.js, keyed by the ids carried inside the decrypted content.
  function bindReadToggle() {
    var holder = content.querySelector("[data-locked-series][data-locked-chapter]");
    var readButton = content.querySelector("#read-toggle");
    if (!holder || !readButton) return;
    var seriesId = holder.getAttribute("data-locked-series");
    var chapterId = holder.getAttribute("data-locked-chapter");
    function sync() {
      var read = isRead(seriesId, chapterId);
      readButton.setAttribute("aria-pressed", read ? "true" : "false");
      readButton.textContent = read ? "Mark as unread" : "Mark as read";
    }
    sync();
    readButton.addEventListener("click", function () {
      setRead(seriesId, chapterId, !isRead(seriesId, chapterId));
      sync();
    });
  }

  function reveal(htmlText) {
    content.innerHTML = htmlText;
    content.hidden = false;
    gate.hidden = true;
    payloadEl.textContent = "";
    input.value = "";
    var heading = content.querySelector("h1");
    if (heading && heading.textContent.trim()) {
      document.title = heading.textContent.trim() + " \u00b7 The Malfoiding Malfoiders Story Reader";
    }
    bindReadToggle();
  }

  function attempt(password, automatic) {
    if (button) button.disabled = true;
    clearError();
    return decryptEnvelope(payload, password).then(function (htmlText) {
      sessionSet(password);
      reveal(htmlText);
      return true;
    }).catch(function (err) {
      if (err && err.code === "unsupported") {
        showError("This browser can't unlock the page. Please use a current browser over https.");
      } else if (automatic) {
        sessionClear();
      } else {
        showError("That password didn't work. Please check it and try again.");
        input.select();
      }
      return false;
    }).then(function (ok) {
      if (button) button.disabled = false;
      if (!ok && !automatic) input.focus();
      return ok;
    });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var password = input.value;
    if (!password) {
      showError("Please enter the password.");
      input.focus();
      return;
    }
    attempt(password, false);
  });

  var remembered = sessionGet();
  if (remembered) attempt(remembered, true);
})();
